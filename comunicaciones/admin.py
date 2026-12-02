from django.contrib import admin

from .models import AdjuntoComunicado, Comunicado, EnvioComunicado, HistorialComunicado


class AdjuntoInline(admin.TabularInline):
    model = AdjuntoComunicado
    extra = 0
    readonly_fields = ('nombre_original', 'tamano', 'subido_por', 'creado')
    exclude = ('archivo',)  # se abre desde la ficha, con control de acceso
    can_delete = False


class EnvioInline(admin.TabularInline):
    model = EnvioComunicado
    extra = 0
    readonly_fields = ('nombre', 'correo', 'unidades', 'comunidad', 'estado', 'error', 'intentos', 'enviado_en')
    exclude = ('residente',)
    can_delete = False


class HistorialInline(admin.TabularInline):
    model = HistorialComunicado
    extra = 0
    readonly_fields = ('usuario', 'accion', 'creado')
    can_delete = False


@admin.register(Comunicado)
class ComunicadoAdmin(admin.ModelAdmin):
    list_display = ('titulo', 'tipo', 'prioridad', 'estado', 'publicado_en', 'actualizado')
    list_filter = ('tipo', 'prioridad', 'estado', 'comunidades')
    search_fields = ('titulo', 'contenido')
    filter_horizontal = ('comunidades', 'unidades')
    inlines = [AdjuntoInline, EnvioInline, HistorialInline]
