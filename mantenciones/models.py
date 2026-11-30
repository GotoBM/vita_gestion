import calendar
import uuid
from datetime import date, timedelta
from pathlib import Path

from django.conf import settings
from django.db import models
from django.utils import timezone

from comunidades.models import Comunidad
from incidencias.models import Incidencia, almacenamiento_privado
from proveedores.models import Proveedor

# Cuánto hacia adelante se proponen fechas futuras para revisión del administrador.
HORIZONTE_DIAS = 90


def sumar_meses(fecha, meses):
    """Suma meses respetando fin de mes: 31-01 + 1 mes = 28/29-02."""
    mes_total = fecha.month - 1 + meses
    anio, mes = fecha.year + mes_total // 12, mes_total % 12 + 1
    return date(anio, mes, min(fecha.day, calendar.monthrange(anio, mes)[1]))


def ruta_archivo(instancia, nombre_original):
    extension = Path(nombre_original).suffix.lower()
    return f'mantenciones/{timezone.now():%Y/%m}/{uuid.uuid4().hex}{extension}'


class PlanMantencion(models.Model):
    """Qué se mantiene, dónde y cada cuánto. Cada fecha concreta es una `Mantencion`."""

    class Categoria(models.TextChoices):
        ASCENSORES = 'ascensores', 'Ascensores'
        SEGURIDAD = 'seguridad', 'Seguridad'
        ELECTRICIDAD = 'electricidad', 'Electricidad'
        AGUA_CLIMA = 'agua_clima', 'Agua / climatización'
        ESPACIOS_COMUNES = 'espacios_comunes', 'Espacios comunes'
        OTRA = 'otra', 'Otra'

    class Tipo(models.TextChoices):
        PREVENTIVA = 'preventiva', 'Preventiva'
        PROGRAMADA = 'programada', 'Programada'

    class Frecuencia(models.TextChoices):
        UNICA = 'unica', 'Única'
        MENSUAL = 'mensual', 'Mensual'
        TRIMESTRAL = 'trimestral', 'Trimestral'
        SEMESTRAL = 'semestral', 'Semestral'
        ANUAL = 'anual', 'Anual'
        PERSONALIZADA = 'personalizada', 'Cada cierta cantidad de meses'

    MESES_POR_FRECUENCIA = {'mensual': 1, 'trimestral': 3, 'semestral': 6, 'anual': 12}

    nombre = models.CharField('Nombre', max_length=150)
    comunidad = models.ForeignKey(Comunidad, verbose_name='Comunidad', on_delete=models.PROTECT, related_name='planes_mantencion')
    instalacion = models.CharField('Instalación o equipo', max_length=150, help_text='Ej.: Ascensor torre B, bombas de agua, portón.')
    categoria = models.CharField('Categoría', max_length=20, choices=Categoria.choices)
    tipo = models.CharField('Tipo', max_length=12, choices=Tipo.choices, default=Tipo.PREVENTIVA)
    descripcion = models.TextField('Descripción del trabajo', blank=True)

    frecuencia = models.CharField('Frecuencia', max_length=15, choices=Frecuencia.choices, default=Frecuencia.MENSUAL)
    intervalo_meses = models.PositiveSmallIntegerField(
        'Cada cuántos meses', null=True, blank=True, help_text='Solo para frecuencia personalizada.')
    fecha_inicio = models.DateField('Primera fecha')
    dias_aviso = models.PositiveSmallIntegerField(
        'Días de aviso', default=7, help_text='Con cuántos días de anticipación se marca como "Próxima".')

    responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name='Responsable interno', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='planes_mantencion')
    proveedor_registrado = models.ForeignKey(
        Proveedor, verbose_name='Proveedor registrado', on_delete=models.PROTECT, null=True, blank=True,
        related_name='planes_mantencion')
    proveedor = models.CharField('Otro proveedor o técnico (no registrado)', max_length=150, blank=True)
    presupuesto = models.DecimalField('Presupuesto estimado (CLP)', max_digits=12, decimal_places=0, null=True, blank=True)
    requiere_autorizacion = models.BooleanField(
        'Requiere autorización del presupuesto', default=False,
        help_text='Cada fecha debe ser confirmada por un administrador antes de ejecutarse.')
    activo = models.BooleanField('Activo', default=True, help_text='Un plan inactivo deja de proponer nuevas fechas.')

    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['comunidad__nombre', 'nombre']
        verbose_name = 'Plan de mantención'
        verbose_name_plural = 'Planes de mantención'

    def __str__(self):
        return f'{self.nombre} · {self.comunidad}'

    @property
    def meses(self):
        if self.frecuencia == self.Frecuencia.PERSONALIZADA:
            return self.intervalo_meses or None
        return self.MESES_POR_FRECUENCIA.get(self.frecuencia)

    @property
    def frecuencia_texto(self):
        if self.frecuencia == self.Frecuencia.PERSONALIZADA and self.intervalo_meses:
            return f'Cada {self.intervalo_meses} meses'
        return self.get_frecuencia_display()

    def siguiente_fecha(self, fecha):
        return sumar_meses(fecha, self.meses) if self.meses else None

    def generar_proximas(self, usuario=None, hasta=None):
        """Propone las fechas futuras que faltan hasta el horizonte, en estado "Por confirmar".

        Nunca confirma ni compromete al proveedor: un administrador debe revisar cada una.
        Devuelve la lista de mantenciones creadas.
        """
        if not self.activo or not self.meses:
            return []
        hasta = hasta or timezone.localdate() + timedelta(days=HORIZONTE_DIAS)
        ultima = self.mantenciones.order_by('-fecha_programada').first()
        fecha = self.siguiente_fecha(ultima.fecha_programada) if ultima else self.fecha_inicio
        creadas = []
        while fecha and fecha <= hasta:
            if fecha >= timezone.localdate():  # no se proponen fechas pasadas
                m = Mantencion.objects.create(plan=self, fecha_programada=fecha, estado=Mantencion.Estado.POR_CONFIRMAR,
                                              proveedor=self.proveedor, proveedor_registrado=self.proveedor_registrado,
                                              responsable=self.responsable)
                HistorialMantencion.objects.create(
                    mantencion=m, usuario=usuario, accion='Fecha propuesta automáticamente; pendiente de confirmación')
                creadas.append(m)
            fecha = self.siguiente_fecha(fecha)
        return creadas


class Mantencion(models.Model):
    """Una fecha concreta de un plan: se confirma, se ejecuta y se registra."""

    class Estado(models.TextChoices):
        POR_CONFIRMAR = 'por_confirmar', 'Por confirmar'
        PROGRAMADA = 'programada', 'Programada'
        EN_EJECUCION = 'en_ejecucion', 'En ejecución'
        EN_REVISION = 'en_revision', 'En revisión'
        COMPLETADA = 'completada', 'Completada'
        CANCELADA = 'cancelada', 'Cancelada'

    ESTADOS_PENDIENTES = (Estado.POR_CONFIRMAR, Estado.PROGRAMADA, Estado.EN_EJECUCION, Estado.EN_REVISION)

    plan = models.ForeignKey(PlanMantencion, on_delete=models.CASCADE, related_name='mantenciones')
    fecha_programada = models.DateField('Fecha programada')
    estado = models.CharField('Estado', max_length=15, choices=Estado.choices, default=Estado.PROGRAMADA)
    responsable = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name='Responsable interno', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='mantenciones_asignadas')
    proveedor_registrado = models.ForeignKey(
        Proveedor, verbose_name='Proveedor registrado', on_delete=models.PROTECT, null=True, blank=True,
        related_name='mantenciones')
    proveedor = models.CharField('Proveedor o técnico', max_length=150, blank=True)
    incidencia = models.ForeignKey(
        Incidencia, verbose_name='Incidencia relacionada', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='mantenciones')

    # Registro de la intervención
    fecha_ejecucion = models.DateField('Fecha de ejecución', null=True, blank=True)
    tecnico = models.CharField('Técnico que ejecutó', max_length=150, blank=True)
    costo = models.DecimalField('Costo final (CLP)', max_digits=12, decimal_places=0, null=True, blank=True)
    observaciones = models.TextField('Observaciones de la intervención', blank=True)
    motivo_cancelacion = models.TextField('Motivo de cancelación', blank=True)

    confirmada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    confirmada_en = models.DateTimeField(null=True, blank=True)
    creada = models.DateTimeField(auto_now_add=True)
    actualizada = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['fecha_programada', 'id']
        verbose_name = 'Mantención'
        verbose_name_plural = 'Mantenciones'
        permissions = [('confirmar_mantencion', 'Puede confirmar fechas, autorizar y validar mantenciones')]

    def __str__(self):
        return f'{self.codigo} · {self.plan.nombre}'

    @property
    def codigo(self):
        return f'MT-{self.pk:04d}' if self.pk else 'MT-nueva'

    @property
    def titulo(self):
        return self.plan.nombre

    @property
    def vencida(self):
        return self.estado in (self.Estado.POR_CONFIRMAR, self.Estado.PROGRAMADA) and \
            self.fecha_programada < timezone.localdate()

    @property
    def proxima(self):
        hoy = timezone.localdate()
        return self.estado == self.Estado.PROGRAMADA and \
            hoy <= self.fecha_programada <= hoy + timedelta(days=self.plan.dias_aviso)

    @property
    def estado_visible(self):
        """Estado que ve el usuario: agrega "Vencida" y "Próxima", que dependen de la fecha."""
        if self.vencida:
            return ('vencida', 'Vencida')
        if self.proxima:
            return ('proxima', 'Próxima')
        return (self.estado, self.get_estado_display())

    @property
    def responsable_nombre(self):
        if self.responsable:
            return self.responsable.get_full_name() or self.responsable.username
        return self.proveedor or 'Sin asignar'


class ArchivoMantencion(models.Model):
    class Tipo(models.TextChoices):
        FOTO = 'foto', 'Fotografía'
        CERTIFICADO = 'certificado', 'Certificado'
        OTRO = 'otro', 'Otro documento'

    mantencion = models.ForeignKey(Mantencion, on_delete=models.CASCADE, related_name='archivos')
    archivo = models.FileField(upload_to=ruta_archivo, storage=almacenamiento_privado)
    tipo = models.CharField(max_length=12, choices=Tipo.choices, default=Tipo.FOTO)
    descripcion = models.CharField('Descripción', max_length=200, blank=True)
    subido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['creado']
        verbose_name = 'Archivo'
        verbose_name_plural = 'Archivos'

    @property
    def es_imagen(self):
        return not self.archivo.name.lower().endswith('.pdf')


class HistorialMantencion(models.Model):
    mantencion = models.ForeignKey(Mantencion, on_delete=models.CASCADE, related_name='historial')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    accion = models.CharField(max_length=250)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-creado', '-id']
        verbose_name = 'Movimiento'
        verbose_name_plural = 'Historial de mantenciones'

    def __str__(self):
        return f'{self.mantencion.codigo}: {self.accion}'
