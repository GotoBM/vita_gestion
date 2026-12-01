from django.contrib import admin

from .models import Documento, HistorialDocumento, VersionDocumento


class VersionInline(admin.TabularInline):
    model = VersionDocumento
    extra = 0
    readonly_fields = ('numero', 'nombre_original', 'tamano', 'nota', 'subida_por', 'creado')
    exclude = ('archivo',)  # el archivo se abre desde la ficha, con control de acceso
    can_delete = False


class HistorialInline(admin.TabularInline):
    model = HistorialDocumento
    extra = 0
    readonly_fields = ('usuario', 'accion', 'creado')
    can_delete = False


@admin.register(Documento)
class DocumentoAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'categoria', 'comunidad', 'estado', 'vence', 'actualizado')
    list_filter = ('categoria', 'estado', 'comunidad')
    search_fields = ('nombre', 'etiquetas', 'descripcion')
    inlines = [VersionInline, HistorialInline]
