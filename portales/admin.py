from django.contrib import admin

from .models import PermisoComite


@admin.register(PermisoComite)
class PermisoComiteAdmin(admin.ModelAdmin):
    list_display = ('comunidad', 'comunicados', 'documentos', 'incidencias', 'mantenciones', 'informes', 'finanzas')
