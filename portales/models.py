from django.conf import settings
from django.db import models

from comunidades.models import Comunidad


class PermisoComite(models.Model):
    """Qué ve el comité de una comunidad en su portal. Sin registro se usan los valores por defecto.

    Las finanzas vienen desactivadas: el comité no accede a datos financieros sin que la
    administración lo habilite (y aun así solo totales por categoría, nunca remuneraciones).
    """

    comunidad = models.OneToOneField(Comunidad, on_delete=models.CASCADE, related_name='permiso_comite')
    comunicados = models.BooleanField('Comunicados publicados', default=True)
    documentos = models.BooleanField('Documentos aprobados para el comité', default=True)
    incidencias = models.BooleanField('Estado general de incidencias', default=True)
    mantenciones = models.BooleanField('Estado de mantenciones', default=True)
    informes = models.BooleanField('Informe mensual', default=True)
    finanzas = models.BooleanField('Resumen financiero', default=False,
                                   help_text='Ingresos, egresos y resultado por categoría. Nunca incluye remuneraciones.')
    actualizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                        related_name='+')
    actualizado = models.DateTimeField(auto_now=True)

    SECCIONES = ('comunicados', 'documentos', 'incidencias', 'mantenciones', 'informes', 'finanzas')

    class Meta:
        verbose_name = 'permisos del comité'
        verbose_name_plural = 'permisos del comité'

    def __str__(self):
        return f'Comité · {self.comunidad}'

    def habilitadas(self):
        return [s for s in self.SECCIONES if getattr(self, s)]
