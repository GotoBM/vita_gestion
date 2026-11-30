import re
import uuid
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Avg
from django.utils import timezone

from comunidades.models import Comunidad
from incidencias.models import almacenamiento_privado

DIAS_AVISO_VENCIMIENTO = 30


def normalizar_rut(valor):
    """'12.345.678-k' -> '12345678-K'."""
    limpio = re.sub(r'[^0-9kK]', '', valor or '').upper()
    return f'{limpio[:-1]}-{limpio[-1]}' if len(limpio) >= 2 else limpio


def validar_rut(valor):
    """Valida el dígito verificador de un RUT chileno (módulo 11)."""
    rut = normalizar_rut(valor)
    if not re.fullmatch(r'\d{7,8}-[\dK]', rut):
        raise ValidationError('Formato de RUT inválido. Ejemplo: 76.123.456-7')
    cuerpo, dv = rut.split('-')
    suma, factor = 0, 2
    for digito in reversed(cuerpo):
        suma += int(digito) * factor
        factor = 2 if factor == 7 else factor + 1
    esperado = {10: 'K', 11: '0'}.get(11 - suma % 11, str(11 - suma % 11))
    if dv != esperado:
        raise ValidationError('El dígito verificador del RUT no es válido.')


def formatear_rut(rut):
    cuerpo, _, dv = (rut or '').partition('-')
    if not cuerpo.isdigit():
        return rut
    return f'{int(cuerpo):,}'.replace(',', '.') + f'-{dv}'


def ruta_documento(instancia, nombre_original):
    return f'proveedores/{timezone.now():%Y/%m}/{uuid.uuid4().hex}{Path(nombre_original).suffix.lower()}'


class CategoriaProveedor(models.Model):
    """Servicios que puede prestar un proveedor. Configurable desde el admin."""

    nombre = models.CharField('Nombre', max_length=80, unique=True)
    activa = models.BooleanField('Activa', default=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Categoría de proveedor'
        verbose_name_plural = 'Categorías de proveedor'

    def __str__(self):
        return self.nombre


class Proveedor(models.Model):
    class Tipo(models.TextChoices):
        EMPRESA = 'empresa', 'Empresa'
        PERSONA = 'persona', 'Persona natural'

    class Estado(models.TextChoices):
        ACTIVO = 'activo', 'Activo'
        INACTIVO = 'inactivo', 'Inactivo'

    tipo = models.CharField('Tipo', max_length=10, choices=Tipo.choices, default=Tipo.EMPRESA)
    rut = models.CharField('RUT', max_length=12, unique=True, validators=[validar_rut])
    nombre = models.CharField('Razón social o nombre', max_length=150)
    nombre_fantasia = models.CharField('Nombre de fantasía', max_length=150, blank=True)
    contacto = models.CharField('Persona de contacto', max_length=150, blank=True)
    correo = models.EmailField('Correo', blank=True)
    telefono = models.CharField('Teléfono', max_length=30, blank=True)
    direccion = models.CharField('Dirección', max_length=200, blank=True)
    categorias = models.ManyToManyField(CategoriaProveedor, verbose_name='Servicios que ofrece', related_name='proveedores')
    comunidades = models.ManyToManyField(
        Comunidad, verbose_name='Comunidades donde trabaja', related_name='proveedores', blank=True)
    estado = models.CharField('Estado', max_length=10, choices=Estado.choices, default=Estado.ACTIVO)
    motivo_inactivo = models.CharField('Motivo de desactivación', max_length=250, blank=True)
    observaciones = models.TextField('Observaciones internas', blank=True)

    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL, verbose_name='Usuario del portal', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='proveedor')

    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Proveedor'
        verbose_name_plural = 'Proveedores'

    def __str__(self):
        return self.nombre_visible

    def save(self, *args, **kwargs):
        self.rut = normalizar_rut(self.rut)
        super().save(*args, **kwargs)

    @property
    def nombre_visible(self):
        return self.nombre_fantasia or self.nombre

    @property
    def rut_formateado(self):
        return formatear_rut(self.rut)

    @property
    def activo(self):
        return self.estado == self.Estado.ACTIVO

    def promedios(self):
        return self.evaluaciones.aggregate(cumplimiento=Avg('cumplimiento'), calidad=Avg('calidad'))

    @property
    def nota(self):
        p = self.promedios()
        if p['cumplimiento'] is None:
            return None
        return round((p['cumplimiento'] + p['calidad']) / 2, 1)


class DocumentoProveedor(models.Model):
    class Tipo(models.TextChoices):
        CONTRATO = 'contrato', 'Contrato'
        COTIZACION = 'cotizacion', 'Cotización'
        CERTIFICADO = 'certificado', 'Certificado'
        TRIBUTARIO = 'tributario', 'Documento tributario'
        OTRO = 'otro', 'Otro'

    proveedor = models.ForeignKey(Proveedor, on_delete=models.CASCADE, related_name='documentos')
    tipo = models.CharField('Tipo', max_length=12, choices=Tipo.choices)
    descripcion = models.CharField('Descripción', max_length=200)
    archivo = models.FileField(upload_to=ruta_documento, storage=almacenamiento_privado)
    vence = models.DateField('Vence el', null=True, blank=True)
    subido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-creado']
        verbose_name = 'Documento de proveedor'
        verbose_name_plural = 'Documentos de proveedor'

    def __str__(self):
        return f'{self.get_tipo_display()} · {self.descripcion}'

    @property
    def estado_vencimiento(self):
        if not self.vence:
            return None
        hoy = timezone.localdate()
        if self.vence < hoy:
            return 'vencido'
        if self.vence <= hoy + timedelta(days=DIAS_AVISO_VENCIMIENTO):
            return 'por_vencer'
        return 'vigente'


class EvaluacionProveedor(models.Model):
    ESCALA = [(i, str(i)) for i in range(1, 6)]

    proveedor = models.ForeignKey(Proveedor, on_delete=models.CASCADE, related_name='evaluaciones')
    cumplimiento = models.PositiveSmallIntegerField(
        'Cumplimiento (plazos y acuerdos)', choices=ESCALA, validators=[MinValueValidator(1), MaxValueValidator(5)])
    calidad = models.PositiveSmallIntegerField(
        'Calidad del trabajo', choices=ESCALA, validators=[MinValueValidator(1), MaxValueValidator(5)])
    observaciones = models.TextField('Observaciones', blank=True)
    trabajo = models.CharField('Trabajo evaluado', max_length=200, blank=True)
    evaluador = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-creada']
        verbose_name = 'Evaluación'
        verbose_name_plural = 'Evaluaciones'

    @property
    def promedio(self):
        return (self.cumplimiento + self.calidad) / 2


class HistorialProveedor(models.Model):
    proveedor = models.ForeignKey(Proveedor, on_delete=models.CASCADE, related_name='historial')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    accion = models.CharField(max_length=250)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-creado', '-id']
        verbose_name = 'Movimiento'
        verbose_name_plural = 'Historial de proveedores'
