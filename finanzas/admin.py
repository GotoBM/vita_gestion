from django.contrib import admin

from .models import CategoriaFinanciera, Importacion, Movimiento, PresupuestoLinea, RegistroFinanzas


@admin.register(CategoriaFinanciera)
class CategoriaFinancieraAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'tipo', 'es_gasto_comun', 'restringida', 'activa', 'orden')
    list_filter = ('tipo', 'activa', 'restringida')
    list_editable = ('orden', 'activa')


@admin.register(Movimiento)
class MovimientoAdmin(admin.ModelAdmin):
    list_display = ('descripcion', 'comunidad', 'tipo', 'categoria', 'monto', 'fecha', 'estado', 'origen')
    list_filter = ('tipo', 'estado', 'origen', 'comunidad', 'categoria')
    search_fields = ('descripcion', 'numero_documento')
    readonly_fields = ('origen', 'importacion', 'ref_externa', 'creado_por', 'creado', 'actualizado')
    date_hierarchy = 'fecha'


@admin.register(PresupuestoLinea)
class PresupuestoLineaAdmin(admin.ModelAdmin):
    list_display = ('comunidad', 'anio', 'categoria', 'monto')
    list_filter = ('anio', 'comunidad')


@admin.register(Importacion)
class ImportacionAdmin(admin.ModelAdmin):
    list_display = ('creado', 'comunidad', 'fuente', 'nombre_archivo', 'importadas', 'duplicadas', 'creado_por')
    readonly_fields = [f.name for f in Importacion._meta.fields]


@admin.register(RegistroFinanzas)
class RegistroFinanzasAdmin(admin.ModelAdmin):
    list_display = ('creado', 'usuario', 'comunidad', 'accion')
    readonly_fields = ('creado', 'usuario', 'comunidad', 'movimiento', 'accion')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
