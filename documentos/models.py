import uuid
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from comunidades.models import Comunidad
from incidencias.models import almacenamiento_privado


def ruta_version(instancia, nombre_original):
    # Nombre aleatorio en disco; el nombre original se guarda aparte solo para la descarga.
    return f'documentos/{timezone.now():%Y/%m}/{uuid.uuid4().hex}{Path(nombre_original).suffix.lower()}'


class Documento(models.Model):
    class Categoria(models.TextChoices):
        LEGAL = 'legal', 'Legales'
        FINANCIERO = 'financiero', 'Financieros'
        RESIDENTES = 'residentes', 'Residentes'
        MANTENCIONES = 'mantenciones', 'Mantenciones'
        PROVEEDORES = 'proveedores', 'Proveedores'
        OPERACIONES = 'operaciones', 'Operaciones e incidencias'
        COMUNICACIONES = 'comunicaciones', 'Comunicaciones'
        OTRO = 'otro', 'Otros'

    # Categorías cuyo contenido debe revisarlo alguien con permiso de aprobación antes de quedar vigente.
    CATEGORIAS_CON_APROBACION = (Categoria.LEGAL, Categoria.FINANCIERO, Categoria.COMUNICACIONES)

    class Estado(models.TextChoices):
        PENDIENTE = 'pendiente', 'Pendiente de aprobación'
        VIGENTE = 'vigente', 'Vigente'
        RECHAZADO = 'rechazado', 'Rechazado'
        ARCHIVADO = 'archivado', 'Archivado'

    class Visibilidad(models.TextChoices):
        INTERNO = 'interno', 'Solo equipo interno'
        COMITE = 'comite', 'Equipo y comité'
        RESIDENTES = 'residentes', 'Equipo, comité y residentes'

    nombre = models.CharField('Nombre', max_length=200)
    categoria = models.CharField('Categoría', max_length=20, choices=Categoria.choices)
    comunidad = models.ForeignKey(
        Comunidad, verbose_name='Comunidad', on_delete=models.PROTECT, null=True, blank=True,
        related_name='documentos', help_text='Vacío = biblioteca general (todas las comunidades).',
    )
    descripcion = models.TextField('Descripción', blank=True)
    etiquetas = models.CharField('Etiquetas', max_length=200, blank=True, help_text='Separadas por coma.')
    estado = models.CharField('Estado', max_length=12, choices=Estado.choices, default=Estado.VIGENTE)
    visibilidad = models.CharField(
        'Quién puede verlo', max_length=12, choices=Visibilidad.choices, default=Visibilidad.INTERNO,
        help_text='Comité y residentes solo verán documentos vigentes, cuando existan sus portales.',
    )
    vence = models.DateField('Vigente hasta', null=True, blank=True)
    aviso_dias = models.PositiveSmallIntegerField(
        'Avisar con (días de anticipación)', default=30,
        validators=[MinValueValidator(1), MaxValueValidator(365)])
    responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name='Responsable', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='documentos_a_cargo',
    )
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='documentos_creados')
    motivo_rechazo = models.CharField('Motivo del rechazo', max_length=300, blank=True)
    aprobado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    aprobado_en = models.DateTimeField(null=True, blank=True)
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-actualizado', '-id']
        verbose_name = 'Documento'
        verbose_name_plural = 'Documentos'
        permissions = [('aprobar_documento', 'Puede aprobar o rechazar documentos')]

    def __str__(self):
        return self.nombre

    @property
    def codigo(self):
        return f'DOC-{self.pk:04d}'

    @property
    def requiere_aprobacion(self):
        return self.categoria in self.CATEGORIAS_CON_APROBACION

    @property
    def version_actual(self):
        # Usa el prefetch de la vista si existe.
        versiones = getattr(self, '_versiones_cache', None)
        if versiones is None:
            versiones = list(self.versiones.all())
            self._versiones_cache = versiones
        return versiones[0] if versiones else None

    @property
    def lista_etiquetas(self):
        return [e.strip() for e in self.etiquetas.split(',') if e.strip()]

    @property
    def estado_vencimiento(self):
        """None, 'por_vencer' o 'vencido'. Los archivados no generan alertas."""
        if not self.vence or self.estado == self.Estado.ARCHIVADO:
            return None
        hoy = timezone.localdate()
        if self.vence < hoy:
            return 'vencido'
        if self.vence <= hoy + timedelta(days=self.aviso_dias):
            return 'por_vencer'
        return None

    @property
    def dias_para_vencer(self):
        return (self.vence - timezone.localdate()).days if self.vence else None


class VersionDocumento(models.Model):
    documento = models.ForeignKey(Documento, on_delete=models.CASCADE, related_name='versiones')
    numero = models.PositiveIntegerField()
    archivo = models.FileField(upload_to=ruta_version, storage=almacenamiento_privado)
    nombre_original = models.CharField(max_length=200)
    tamano = models.PositiveIntegerField(default=0)
    nota = models.CharField('Qué cambió', max_length=250, blank=True)
    subida_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-numero']
        unique_together = [('documento', 'numero')]
        verbose_name = 'Versión'
        verbose_name_plural = 'Versiones'

    def __str__(self):
        return f'{self.documento} v{self.numero}'

    @property
    def extension(self):
        return Path(self.nombre_original).suffix.lower().lstrip('.')

    @property
    def es_imagen(self):
        return self.extension in ('jpg', 'jpeg', 'png')

    @property
    def es_pdf(self):
        return self.extension == 'pdf'

    @property
    def previsualizable(self):
        return self.es_imagen or self.es_pdf

    @property
    def icono(self):
        return {
            'pdf': 'bi-file-earmark-pdf', 'docx': 'bi-file-earmark-word', 'xlsx': 'bi-file-earmark-excel',
        }.get(self.extension, 'bi-file-earmark-image')


class HistorialDocumento(models.Model):
    documento = models.ForeignKey(Documento, on_delete=models.CASCADE, related_name='historial')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    accion = models.CharField(max_length=250)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-creado', '-id']
        verbose_name = 'Movimiento'
        verbose_name_plural = 'Historial de documentos'

    def __str__(self):
        return f'{self.documento.codigo}: {self.accion}'
