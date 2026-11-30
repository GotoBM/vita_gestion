from django.contrib import admin
from .models import Residente, RelacionUnidad

class RelacionInline(admin.TabularInline):
    model = RelacionUnidad
    extra = 0

@admin.register(Residente)
class ResidenteAdmin(admin.ModelAdmin):
    list_display = ('apellidos','nombres','correo','telefono','estado')
    search_fields = ('nombres','apellidos','correo')
    list_filter = ('estado',)
    inlines = [RelacionInline]

@admin.register(RelacionUnidad)
class RelacionUnidadAdmin(admin.ModelAdmin):
    list_display = ('residente','unidad','tipo','fecha_inicio','fecha_termino')
    list_filter = ('tipo','unidad__comunidad')
    search_fields = ('residente__nombres','residente__apellidos','unidad__identificador')
