from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from comunidades.models import Comunidad, Unidad


class Tipo(models.TextChoices):
    INGRESO = 'ingreso', 'Ingreso'
    EGRESO = 'egreso', 'Egreso'


class CategoriaFinanciera(models.Model):
    """Catálogo configurable desde /admin/. Las 'restringidas' (remuneraciones) solo las ve
    quien tiene el permiso finanzas.ver_remuneraciones."""

    nombre = models.CharField('Nombre', max_length=80)
    tipo = models.CharField('Tipo', max_length=8, choices=Tipo.choices)
    es_gasto_comun = models.BooleanField(
        'Es cobro de gasto común', default=False, help_text='Se usa en la sección Gastos comunes y morosidad.')
    restringida = models.BooleanField(
        'Restringida', default=False, help_text='Solo visible con el permiso "Puede ver remuneraciones".')
    activa = models.BooleanField('Activa', default=True)
    orden = models.PositiveSmallIntegerField(default=100)

    class Meta:
        ordering = ['tipo', 'orden', 'nombre']
        constraints = [models.UniqueConstraint(fields=['nombre', 'tipo'], name='categoria_financiera_unica')]
        verbose_name = 'Categoría financiera'
        verbose_name_plural = 'Categorías financieras'

    def __str__(self):
        return self.nombre


class Importacion(models.Model):
    class Fuente(models.TextChoices):
        COMUNIDADFELIZ = 'comunidadfeliz', 'ComunidadFeliz (exportación CSV)'
        SWAPPI = 'swappi', 'Swappi (exportación CSV)'
        PLANILLA = 'planilla', 'Planilla propia (CSV)'

    comunidad = models.ForeignKey(Comunidad, on_delete=models.PROTECT, related_name='importaciones_financieras')
    fuente = models.CharField('Origen de los datos', max_length=16, choices=Fuente.choices)
    nombre_archivo = models.CharField(max_length=200)
    filas = models.PositiveIntegerField(default=0)
    importadas = models.PositiveIntegerField(default=0)
    duplicadas = models.PositiveIntegerField(default=0)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-creado', '-id']
        verbose_name = 'Importación'
        verbose_name_plural = 'Importaciones'

    def __str__(self):
        return f'{self.get_fuente_display()} · {self.nombre_archivo}'


class Movimiento(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = 'pendiente', 'Pendiente'
        PAGADO = 'pagado', 'Pagado'
        ANULADO = 'anulado', 'Anulado'

    class Origen(models.TextChoices):
        MANUAL = 'manual', 'Registro manual'
        IMPORTADO = 'importado', 'Importado'

    comunidad = models.ForeignKey(Comunidad, verbose_name='Comunidad', on_delete=models.PROTECT,
                                  related_name='movimientos')
    tipo = models.CharField('Tipo', max_length=8, choices=Tipo.choices)
    categoria = models.ForeignKey(CategoriaFinanciera, verbose_name='Categoría', on_delete=models.PROTECT,
                                  related_name='movimientos')
    descripcion = models.CharField('Descripción', max_length=200)
    monto = models.PositiveBigIntegerField('Monto (CLP)', validators=[MinValueValidator(1)])
    fecha = models.DateField('Fecha', help_text='Fecha de emisión o del período al que corresponde.')
    vence = models.DateField('Vence el', null=True, blank=True)
    estado = models.CharField('Estado', max_length=10, choices=Estado.choices, default=Estado.PENDIENTE)
    fecha_pago = models.DateField('Fecha de pago', null=True, blank=True)
    unidad = models.ForeignKey(Unidad, verbose_name='Unidad', on_delete=models.PROTECT, null=True, blank=True,
                               related_name='movimientos', help_text='Para cobros de gastos comunes por unidad.')
    proveedor = models.ForeignKey('proveedores.Proveedor', verbose_name='Proveedor', on_delete=models.PROTECT,
                                  null=True, blank=True, related_name='movimientos')
    numero_documento = models.CharField('N° de documento', max_length=40, blank=True,
                                        help_text='Factura, boleta o comprobante.')
    documento = models.ForeignKey('documentos.Documento', verbose_name='Documento asociado',
                                  on_delete=models.SET_NULL, null=True, blank=True, related_name='movimientos')
    observaciones = models.TextField('Observaciones', blank=True)
    motivo_anulacion = models.CharField('Motivo de anulación', max_length=300, blank=True)
    origen = models.CharField(max_length=10, choices=Origen.choices, default=Origen.MANUAL)
    importacion = models.ForeignKey(Importacion, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='movimientos')
    ref_externa = models.CharField(max_length=64, blank=True,
                                   help_text='Identificador de la fila en el origen (evita importar dos veces).')
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                   related_name='movimientos_creados')
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-fecha', '-id']
        verbose_name = 'Movimiento'
        verbose_name_plural = 'Movimientos'
        permissions = [('ver_remuneraciones', 'Puede ver remuneraciones'),
                       ('importar_movimiento', 'Puede importar movimientos'),
                       ('exportar_movimiento', 'Puede exportar información financiera')]
        constraints = [models.UniqueConstraint(
            fields=['comunidad', 'ref_externa'], condition=~models.Q(ref_externa=''),
            name='movimiento_ref_externa_unica')]
        indexes = [models.Index(fields=['comunidad', 'fecha']), models.Index(fields=['estado', 'vence'])]

    def __str__(self):
        return f'{self.codigo} · {self.descripcion}'

    @property
    def codigo(self):
        return f'MOV-{self.pk:05d}'

    @property
    def vencido(self):
        return self.estado == self.Estado.PENDIENTE and self.vence is not None and self.vence < timezone.localdate()

    @property
    def dias_vencido(self):
        return (timezone.localdate() - self.vence).days if self.vencido else 0

    @property
    def monto_con_signo(self):
        return self.monto if self.tipo == Tipo.INGRESO else -self.monto


class PresupuestoLinea(models.Model):
    comunidad = models.ForeignKey(Comunidad, on_delete=models.PROTECT, related_name='presupuestos')
    anio = models.PositiveSmallIntegerField('Año')
    categoria = models.ForeignKey(CategoriaFinanciera, on_delete=models.PROTECT, related_name='presupuestos')
    monto = models.PositiveBigIntegerField('Monto anual (CLP)', default=0)
    actualizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['anio', 'categoria__tipo', 'categoria__orden']
        constraints = [models.UniqueConstraint(fields=['comunidad', 'anio', 'categoria'], name='presupuesto_unico')]
        verbose_name = 'Línea de presupuesto'
        verbose_name_plural = 'Presupuestos'

    def __str__(self):
        return f'{self.comunidad} {self.anio} · {self.categoria}: {self.monto}'


class RegistroFinanzas(models.Model):
    """Bitácora del módulo: altas, cambios, pagos, anulaciones, importaciones y exportaciones."""

    comunidad = models.ForeignKey(Comunidad, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    movimiento = models.ForeignKey(Movimiento, on_delete=models.CASCADE, null=True, blank=True,
                                   related_name='historial')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    accion = models.CharField(max_length=250)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-creado', '-id']
        verbose_name = 'Registro'
        verbose_name_plural = 'Bitácora de finanzas'

    def __str__(self):
        return self.accion
