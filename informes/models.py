from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from comunidades.models import Comunidad


class InformeProgramado(models.Model):
    """Informe mensual de una comunidad que se envía solo, por correo, a destinatarios internos."""

    nombre = models.CharField('Nombre', max_length=120)
    comunidad = models.ForeignKey(Comunidad, verbose_name='Comunidad', on_delete=models.CASCADE,
                                  related_name='informes_programados')
    dia = models.PositiveSmallIntegerField(
        'Día de envío', default=5, validators=[MinValueValidator(1), MaxValueValidator(28)],
        help_text='Día del mes en que se envía el informe del mes anterior (1 a 28).')
    destinatarios = models.ManyToManyField(
        settings.AUTH_USER_MODEL, verbose_name='Destinatarios', related_name='informes_recibidos',
        help_text='Solo personas del equipo con acceso a la comunidad y permiso para ver informes.')
    activo = models.BooleanField('Activo', default=True)
    ultimo_periodo = models.CharField('Último período enviado', max_length=7, blank=True)
    ultimo_envio = models.DateTimeField('Último envío', null=True, blank=True)
    ultimo_resultado = models.CharField('Resultado del último envío', max_length=250, blank=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['comunidad__nombre', 'nombre']
        verbose_name = 'informe programado'
        verbose_name_plural = 'informes programados'

    def __str__(self):
        return f'{self.nombre} · {self.comunidad}'


class RegistroInforme(models.Model):
    """Cada generación o exportación de un informe (RF-19/RF-20: registrar generación y exportación)."""

    class Formato(models.TextChoices):
        PANTALLA = 'pantalla', 'En pantalla'
        CSV = 'csv', 'CSV'
        EXCEL = 'excel', 'Excel'
        PDF = 'pdf', 'PDF / impresión'
        CORREO = 'correo', 'Correo programado'

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    informe = models.CharField('Informe', max_length=30)
    titulo = models.CharField('Título', max_length=120)
    formato = models.CharField('Formato', max_length=10, choices=Formato.choices)
    comunidad = models.ForeignKey(Comunidad, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    periodo = models.CharField('Período', max_length=7, blank=True)
    filtros = models.CharField('Filtros', max_length=300, blank=True)
    programado = models.ForeignKey(InformeProgramado, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='registros')
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-creado', '-id']
        verbose_name = 'registro de informe'
        verbose_name_plural = 'registro de informes'
        permissions = [('generar_informe', 'Puede generar y exportar informes')]

    def __str__(self):
        return f'{self.titulo} · {self.get_formato_display()}'
