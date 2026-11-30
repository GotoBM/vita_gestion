from django.contrib import admin

from .models import CategoriaProveedor, DocumentoProveedor, EvaluacionProveedor, HistorialProveedor, Proveedor


@admin.register(CategoriaProveedor)
class CategoriaAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'activa')
    list_editable = ('activa',)


class DocumentoInline(admin.TabularInline):
    model = DocumentoProveedor
    extra = 0
    readonly_fields = ('archivo', 'subido_por', 'creado')


class EvaluacionInline(admin.TabularInline):
    model = EvaluacionProveedor
    extra = 0


class HistorialInline(admin.TabularInline):
    model = HistorialProveedor
    extra = 0
    readonly_fields = ('usuario', 'accion', 'creado')
    can_delete = False


@admin.register(Proveedor)
class ProveedorAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'rut', 'contacto', 'telefono', 'estado')
    list_filter = ('estado', 'tipo', 'categorias', 'comunidades')
    search_fields = ('nombre', 'nombre_fantasia', 'rut', 'contacto')
    filter_horizontal = ('categorias', 'comunidades')
    inlines = [DocumentoInline, EvaluacionInline, HistorialInline]
