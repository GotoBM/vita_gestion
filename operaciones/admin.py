from django.contrib import admin

from .models import ComentarioTarea, HistorialTarea, Tarea


class ComentarioInline(admin.TabularInline):
    model = ComentarioTarea
    extra = 0


class HistorialInline(admin.TabularInline):
    model = HistorialTarea
    extra = 0
    readonly_fields = ('usuario', 'accion', 'creado')
    can_delete = False


@admin.register(Tarea)
class TareaAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'titulo', 'comunidad', 'estado', 'prioridad', 'fecha_limite')
    list_filter = ('estado', 'prioridad', 'categoria', 'comunidad')
    search_fields = ('titulo', 'descripcion', 'proveedor_externo')
    inlines = [ComentarioInline, HistorialInline]
