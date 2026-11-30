from django.contrib import admin

from .models import ArchivoMantencion, HistorialMantencion, Mantencion, PlanMantencion


class MantencionInline(admin.TabularInline):
    model = Mantencion
    extra = 0
    fields = ('fecha_programada', 'estado', 'responsable', 'costo')


@admin.register(PlanMantencion)
class PlanAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'comunidad', 'categoria', 'frecuencia', 'activo')
    list_filter = ('categoria', 'frecuencia', 'activo', 'comunidad')
    search_fields = ('nombre', 'instalacion', 'proveedor')
    inlines = [MantencionInline]


class ArchivoInline(admin.TabularInline):
    model = ArchivoMantencion
    extra = 0
    readonly_fields = ('archivo', 'subido_por', 'creado')


class HistorialInline(admin.TabularInline):
    model = HistorialMantencion
    extra = 0
    readonly_fields = ('usuario', 'accion', 'creado')
    can_delete = False


@admin.register(Mantencion)
class MantencionAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'plan', 'fecha_programada', 'estado', 'costo')
    list_filter = ('estado', 'plan__categoria', 'plan__comunidad')
    inlines = [ArchivoInline, HistorialInline]
