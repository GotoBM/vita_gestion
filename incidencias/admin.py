from django.contrib import admin

from .models import ComentarioIncidencia, FotoIncidencia, HistorialIncidencia, Incidencia


class FotoInline(admin.TabularInline):
    model = FotoIncidencia
    extra = 0
    readonly_fields = ('archivo', 'subida_por', 'creada')


class ComentarioInline(admin.TabularInline):
    model = ComentarioIncidencia
    extra = 0


class HistorialInline(admin.TabularInline):
    model = HistorialIncidencia
    extra = 0
    readonly_fields = ('usuario', 'accion', 'creado')
    can_delete = False


@admin.register(Incidencia)
class IncidenciaAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'titulo', 'comunidad', 'categoria', 'prioridad', 'estado', 'fecha_reporte')
    list_filter = ('estado', 'prioridad', 'categoria', 'comunidad')
    search_fields = ('titulo', 'descripcion', 'ubicacion', 'reportante_nombre')
    inlines = [FotoInline, ComentarioInline, HistorialInline]
